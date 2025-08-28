import { Entity, Column, PrimaryGeneratedColumn, CreateDateColumn, ManyToOne, JoinColumn } from 'typeorm';
import { Project } from './project.entity';

@Entity('plans')
export class Plan {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'project_id', type: 'uuid' })
    projectId: string;

    @Column({ type: 'jsonb', name: 'target_stack' })
    targetStack: Record<string, any>;

    @Column({ type: 'jsonb' })
    estimate: Record<string, any>;

    @Column({ type: 'text' })
    rationale: string;

    @CreateDateColumn({ name: 'created_at' })
    createdAt: Date;

    @ManyToOne(() => Project, project => project.plans)
    @JoinColumn({ name: 'project_id' })
    project: Project;
}
