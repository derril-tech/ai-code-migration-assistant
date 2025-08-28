import { Entity, Column, PrimaryGeneratedColumn, CreateDateColumn, ManyToOne, JoinColumn } from 'typeorm';
import { Project } from './project.entity';

@Entity('pull_requests')
export class PullRequest {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'project_id', type: 'uuid' })
    projectId: string;

    @Column({ type: 'text' })
    branch: string;

    @Column({ type: 'text', name: 'pr_url' })
    prUrl: string;

    @Column({ type: 'text' })
    status: string;

    @Column({ type: 'jsonb' })
    meta: Record<string, any>;

    @CreateDateColumn({ name: 'created_at' })
    createdAt: Date;

    @ManyToOne(() => Project, project => project.pullRequests)
    @JoinColumn({ name: 'project_id' })
    project: Project;
}
