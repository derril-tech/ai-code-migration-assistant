import { Entity, Column, PrimaryGeneratedColumn, CreateDateColumn, ManyToOne, JoinColumn, OneToMany } from 'typeorm';
import { Organization } from './organization.entity';
import { User } from './user.entity';
import { Snapshot } from './snapshot.entity';
import { Plan } from './plan.entity';
import { PullRequest } from './pull-request.entity';
import { Export } from './export.entity';

@Entity('projects')
export class Project {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'org_id', type: 'uuid' })
    organizationId: string;

    @Column({ type: 'text' })
    name: string;

    @Column({ type: 'text' })
    repoUrl: string;

    @Column({ type: 'text', name: 'default_branch' })
    defaultBranch: string;

    @Column({ name: 'created_by', type: 'uuid' })
    createdById: string;

    @CreateDateColumn({ name: 'created_at' })
    createdAt: Date;

    @ManyToOne(() => Organization, org => org.projects)
    @JoinColumn({ name: 'org_id' })
    organization: Organization;

    @ManyToOne(() => User, user => user.createdProjects)
    @JoinColumn({ name: 'created_by' })
    createdBy: User;

    @OneToMany(() => Snapshot, snapshot => snapshot.project)
    snapshots: Snapshot[];

    @OneToMany(() => Plan, plan => plan.project)
    plans: Plan[];

    @OneToMany(() => PullRequest, pr => pr.project)
    pullRequests: PullRequest[];

    @OneToMany(() => Export, export_ => export_.project)
    exports: Export[];
}
